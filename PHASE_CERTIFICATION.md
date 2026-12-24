# Dofus Atlas — Phase Certification

Tests, CI et certification : ce qui tourne, quand, et ce que ça prouve.

## Principe

Une PR verte ne suffit jamais à déclarer une phase terminée. Trois états :

- `CODE_DONE` : code écrit, diff relu.
- `VALIDATED` : tests ciblés réellement exécutés et `PASS`.
- `CERTIFIED` : validation complète `PASS` sur le SHA exact.

`PHASE CERTIFICATION: PASS` n'est émis que pour `CERTIFIED`, qui seul autorise « phase terminée », « validée définitivement » ou
« 100 % terminée ». Un nouveau commit rend l'ancien résultat obsolète.

## Règles de travail

- Tests ciblés à chaque micro-lot; la certification ne les remplace pas.
- Un test utile est migré vers le nouveau chemin, ou prouvé obsolète. Jamais retiré
  parce que l'ancien module disparaît.
- Ni `skip`, ni `xfail`, ni liste d'exceptions pour obtenir du vert. Une relance
  sert au diagnostic, elle n'efface pas un échec.
- Au moment d'écrire un test : module le plus proche d'abord, puis
  `agent check --run-tests`. Lire `not_covered` : ce qui n'a pas tourné.

## Doctor en premier : orchestration automatique

| Moment | Ce qui tourne |
|---|---|
| Brouillon | contrôles légers; aucune certification |
| PR Ready, et chaque commit suivant | `Doctor / CI Plan` choisit selon le diff exact, puis lance |
| `main` | la FULL, seule propriétaire du verdict de phase |
| Synchronisation vers l'app | EXE et installateur |

- Un fichier supprimé ou renommé, un périmètre inconnu ou le moteur de certification
  modifié imposent la FULL. Au moindre doute, sélection large.
- Le moteur d'impact retire seulement les tests dont il prouve qu'ils n'atteignent
  pas le changement. Groupes critiques, registre CI et tests modifiés tournent
  toujours.
- Un résultat vert de la même branche est réutilisé seulement si rien de ce qui a
  changé ne l'atteint, preuve authentifiée auprès de GitHub.
- Les tests les plus à risque passent en premier; un échec arrête la suite, notée
  `NOT_RUN`. Un nouveau commit annule l'ancien passage.
- Doctor ne publie rien et une sélection n'est jamais un résultat.

Le titre de la PR ne décide de rien. Routes : `tools/atlas_doctor_lib/ci_routes.json`.

## EXE et benchmarks

L'EXE n'est construit ni sur une PR ni après une fusion : il est `NOT_RUN`, jamais
`PASS`. Un EXE en échec bloque la publication.

Benchmarks sur une PR seulement si elle touche packaging, démarrage, dépendances ou
données livrées (`HEAVY_CI_TRIGGERS`). Un JSON de `data/` seul ne les lance pas : son
effet sur la RAM est `NOT_RUN`.

## Livrer une PR

Branche depuis `main` à jour, une seule session par branche, PR en **Draft**, issue de
contrat distincte. Travail relu : rapport au SHA final, puis **Ready**. Joindre une
capture si l'affichage change, la preuve Graphify et les consommateurs pour une suppression.
Jamais de jeton, capture réseau, chemin personnel ni progression dans Git.

```text
<!-- ATLAS_DELIVERY_CONTRACT_START -->
{"schema_version": 1, "requirements": [
  {"id": "REQ-001", "kind": "code", "description": "Résultat mesurable"},
  {"id": "REQ-002", "kind": "manual", "description": "Essai sous Windows / DOFUS"}
]}
<!-- ATLAS_DELIVERY_CONTRACT_END -->
```

ID stable : 2 à 12 majuscules, 1 à 3 chiffres possibles, un tiret, 3 à 6 chiffres. Types :
`code`, `docs`, `manual`. Une PR ne réduit jamais le contrat; le rapport du modèle de PR
reprend chaque ID.

- `DONE` : `evidence_files` présents, dont un modifié par la PR, et `test_files` pour du
  code. Veut dire « compté », pas « testé ». Jamais pour `manual` par un agent.
- `DEFERRED` : `followup_issue` ouverte qui cite l'ID, et `safety_evidence`. Pour du code
  ou des docs, le contrat doit porter `"allow_deferral": true`.

ID oublié, SHA périmé, fichier absent ou suivi fermé : contrôle rouge.

## Protection de `main`

PR à jour, contrôles verts, discussions résolues; ni suppression ni push forcé. Modèles dans
`.github/rulesets/`. Seul le propriétaire change les réglages. « Allow auto-merge » reste
éteint : il compte un contrôle sauté comme vert. Actions épinglées par SHA, runners GitHub
seulement, dépendances Python avec empreintes.

## Contrôles exigés pour fusionner

- `Public PR / Safe Validation` : verdict de la PR. Exige Doctor FAST, la dette
  statique et tout ce que Doctor a choisi.
- `Certification Policy / Merge Gate` : ciblé pour un risque faible ou moyen, vraie
  FULL du même SHA sinon.
- `Doctor / CI Verdict` : refuse un contrôle choisi mais sauté, annulé ou rouge.
- `Atlas Delivery Guard / Delivery Contract` : voir « Livrer une PR ».

**Un contrôle sauté n'est pas vert**, même si GitHub le compte ainsi. Sur un
brouillon, ces quatre noms sont absents exprès (#629).

## Après fusion sur main : une FULL propriétaire unique

`Phase Certification / Full Validation` lance `tools.atlas_integrity full`, défini par
`tools/atlas_integrity_policy.json` : architecture, identité, persistence, startup,
cycle de vie Qt, ressources, tests, CI, golden flows, `FULL_SUITE` et
`DATA_INTEGRITY`.

- `FULL_SUITE` est toujours `PASS` pour certifier.
- Un groupe déjà prouvé dans la même exécution n'est pas rejoué; preuve manquante ou
  ambiguë, il l'est.
- L'application vérifie ensuite cette preuve sans relancer de FULL.
- Une publication exige une vraie FULL, jamais un résultat ciblé.
- Les images LFS viennent d'un cache recontrôlé par SHA-256; son absence ne coûte
  que du temps.

## Dette préexistante et non-régression

Le Guide n'est vert que si le manifeste est `CERTIFIED`, les catalogues chargés et
non vides, sans erreur de prérequis ni succès manquant : `GUIDE_CERTIFIED`. Sinon
`GUIDE_NOT_CERTIFIED` fait échouer la certification.
`PASS_BASELINE_NON_REGRESSION` (`tools/guide_phase2_baseline.json`) reste un
diagnostic historique : il ne veut jamais dire « GUIDE CERTIFIED ».

## Aides à la lecture

Elles ne changent aucun verdict.

- **PR rouge** : un seul commentaire donne la vraie cause, puis passe à « Résolu ».
  Un nouveau workflow de PR doit être ajouté à sa liste.
- **Code ajouté sans test** : dix annotations au plus. Code lancé dans un autre
  processus : non vu.
- **Test instable** : seulement en quarantaine avec son issue ouverte, sur une PR, si
  une relance passe. La FULL ignore la quarantaine. Un « rouge puis vert sur le même
  commit » n'est pas une preuve d'instabilité.

## Rapport final

- `PASS` : exécuté et réussi. `FAIL` : exécuté et échoué.
- `NOT RUN` : non exécuté. `BLOCKED` : empêché.

Ne jamais transformer `NOT RUN` ou `BLOCKED` en validation. Sans FULL `PASS` sur le
SHA exact, la phase reste ouverte.

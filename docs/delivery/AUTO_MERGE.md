# Fusion automatique (#661)

`auto-merge.yml` et `tools/ci_auto_merge.py`. **Désactivée** tant que le propriétaire
n'a pas fait les réglages ci-dessous. Aucun fichier du dépôt ne peut l'activer.

## Ce qu'elle fait

Après chaque validation d'une PR ou de `main`, elle relit tout et fait **une seule** chose :

1. `main` est rouge : rien.
2. Une PR est prête : elle la fusionne si `main` est entièrement validée, sinon elle attend.
3. Une PR à jour est en validation : elle attend, sans toucher aux autres.
4. Sinon, elle met à jour avec `main` la PR verte en retard la plus ancienne, et elle seule.

Une PR est prête si elle est Ready, sans conflit, à jour avec `main`, acceptée par le
ruleset, et si ces contrôles ont **réussi** sur son dernier commit : `Public PR / Safe
Validation`, `Certification Policy / Merge Gate`, `Doctor / CI Verdict`, `Atlas Delivery
Guard / Delivery Contract`, plus tout autre contrôle exigé par le ruleset. Sauté, annulé,
neutre, en cours ou absent : non. Un contrôle non obligatoire rouge arrête aussi la PR,
par exemple une preuve Qt.

La fusion est un merge commit, demandée à GitHub pour le SHA exact. GitHub la refuse si
la PR ou `main` a bougé entre-temps.

Une mise à jour est la fusion de `main` dans la PR. Le `head_sha` du rapport de livraison
suit seulement si le nouveau commit a pour parents l'ancien commit et `main`. Tous les
contrôles repartent, avec réutilisation des preuves (3/n).

## Ce qu'elle ne touche jamais

- Brouillon, PR de robot (Dependabot compris), PR venant d'un autre dépôt.
- PR dont le titre ou un label dit « permanent », « ne pas fusionner » ou « do not
  merge », ou dont une ligne de la description commence ainsi.
- Branche `sync/…`. La PR de synchro est dans Dof-Atlas-App, et l'outil refuse tout autre
  dépôt que Dof-Atlas.
- PR en conflit : il faut le résoudre à la main.

## Tout couper

Settings > Secrets and variables > Actions > Variables : mettre `ATLAS_AUTO_MERGE` à
`off`, ou supprimer la variable. L'arrêt vaut pour toute action qui n'a pas commencé.
Une fusion déjà demandée à GitHub ne s'annule pas. Supprimer le jeton coupe aussi tout.

Pour retenir une seule PR : la repasser en brouillon.

## Réglages à faire par le propriétaire, dans cet ordre

État lu le 23/12/2026. Ne pas faire l'étape 6 avant les autres.

1. Settings > Rules > Rulesets > « Protect Dof'Atlas main » > Require status checks :
   ajouter `Atlas Delivery Guard / Delivery Contract`, source GitHub Actions. Choisir la
   même source pour `Public PR / Safe Validation`. Garder `Certification Policy / Merge
   Gate` et « Require branches to be up to date ». Les PR Dependabot auront alors besoin
   d'une issue et d'un contrat, même pour une fusion à la main.
2. Même ruleset, « Require a pull request » : ne laisser que « Merge » comme méthode.
   Avec squash ou rebase, `main` ne peut pas réutiliser la validation de la PR.
3. Settings > Environments > New environment : `auto-merge`. Deployment branches and
   tags > Selected branches and tags > `main` seulement. Aucun reviewer, sinon chaque
   fusion attend un clic. À créer **avant** l'étape 6 : sinon GitHub le crée sans protection.
4. Profil > Settings > Developer settings > Fine-grained tokens : un jeton limité au dépôt
   Dof-Atlas, avec expiration. Droits « Repository » : Contents, Pull requests et
   Workflows en « Read and write ». Rien d'autre.
5. Dans l'environnement `auto-merge` : secret `ATLAS_MERGE_TOKEN` avec ce jeton. Jamais
   dans les secrets du dépôt, que toute branche pourrait lire.
6. **Activation** : Settings > Secrets and variables > Actions > Variables :
   `ATLAS_AUTO_MERGE` = `on`.

Laisser « Allow auto-merge » désactivé dans Settings > General. Laisser les droits du
jeton des workflows en lecture seule.

Pourquoi un jeton à part : ce qui est poussé avec le jeton ordinaire des workflows ne
lance pas la validation de `main`. « Workflows » sert aux PR qui modifient un workflow.

## Voir ce qu'elle ferait

Actions > Atlas Auto Merge > Run workflow : simulation seule, même quand elle est
activée. Le tableau est dans le résumé du passage. En local, `GITHUB_TOKEN` défini :

```powershell
py -3.13 -m tools.ci_auto_merge
```

## Limites

- `main` rouge arrête tout : la PR de réparation se fusionne à la main.
- Elle réagit à la fin d'un contrôle. Une conversation résolue après coup ne la réveille
  pas : la fusionner à la main, ou relancer le dernier passage « Atlas Auto Merge ».
- Les fusions apparaissent au nom du propriétaire du jeton. Jeton expiré : passage rouge,
  aucune fusion.

# V4-02 — AI Context et continuité IA

Contrat source : #467. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-01 (#466 / #503). État : préparation, NOT_RUN.

## Points d'entrée vérifiés dans l'arbre
- `tools/ai_context.py`
- `tools/agent.py`
- `tools/agent_planner.py`
- `tools/agent_task_profiles.py`
- `AI_CONTEXT.md`

## Stratégie de réalisation
Le routeur classe déjà les chemins, propose contexte et tests et produit un handoff. Ne pas inventer une seconde indexation. Observer deux tâches isolées (petit bug et petite feature sans livraison fonctionnelle V4) et une interruption/reprise. Réutiliser les profils et le reçu compact #448, l'index Git et #438. Identifier où un chemin module est classé trop large avant correction; traiter uniquement ces cas, puis vérifier chemins inconnus, dérive et conflit d'écriture. Conserver les règles de lecture exact-SHA; le contexte réduit ne doit pas supprimer les règles obligatoires.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan tools/ai_context.py tools/agent.py tools/agent_planner.py --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_ai_context tests.test_agent_checkpoint tests.test_agent_plan_cli tests.test_agent_scope_tests
```
Comparaison des fichiers lus, taille du contexte, commandes, temps setup/dev/tests/CI, reprise <2 min et >70% temps actif dev comme cibles, pas des PASS. OPTV-013/039; contributeur 037/040.

Les chemins et tests sont des candidats issus de l'inventaire Git, non un reçu Doctor ni une preuve de couverture. Revalider HEAD, dépendances, consommateurs et règles avant édition ; ajuster le lot au plan réel, utiliser Graphify exact-SHA pour toute opération structurelle. Les tests ne sont pas exécutés à ce stade. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #467 demeure l'autorité ; pas de registre d'état parallèle.

## Rejeu Quêtes et launcher — 17 décembre 2026

Base commune `main@07ef2926fc8fd94067eda5d0abab21206f09435c`. Comparaison du
routeur avant `b22c50ec37491eceab8675eecf399efb12c43ac0` et après
`f7916cfba93e350cdc863833f2fc4592a8a9693a`. Les preuves de ce tableau portent
sur ces révisions et sur les modifications locales indiquées, pas sur un
futur SHA distant. Aucun patch expérimental n'est livré.

| Cas | Repères avant → après | Transport `route --json` | Tests du cas |
| --- | --- | ---: | --- |
| Réparer le banc du cache Quêtes | Thème et composants génériques → catalogue Quêtes et service de progression | 629 → 673 octets | 13/16 à la base ; 16/16 avec les fixtures locales réalignées |
| Ajouter la racine d'installation au diagnostic disque | Aucun → budget disque et launcher | 624 → 700 octets | 5/5 à la base et 5/5 avec le diagnostic expérimental |

Le routeur consomme le propriétaire et les ancres de la carte existante,
sans deuxième registre ni suppression de lectures obligatoires. Le test
du cache appartient à Quêtes ; le budget disque, son test et le launcher
ont un périmètre d'installation distinct du démarrage Qt. Le repli d'un
chemin sans propriétaire reste générique et borné. Doctor conserve le refus
d'éditer les chemins sans propriétaire et son propre reçu de règles.

- **Quêtes :** modification locale de
  `tests/test_lazy_quests_detail_cache.py` seulement. Le nouvel agent a relu
  le reçu et le diff de ce fichier : il a retrouvé le test depuis
  `handoff --against`, en environ 3 s après sa première commande locale,
  hors attachement et raisonnement. Son lancement pytest s'est arrêté à la
  collecte (répertoire temporaire non inscriptible) ; les 16 réussites
  proviennent du rejeu de la même copie par le premier agent (1,89 s écoulée,
  1,09 s pytest). Le témoin Quêtes propre reprend en 0,48 s avant / 0,57 s
  après ; reprise modifiée en 0,54 s (médianes de 3 processus frais).
- **Launcher :** sources du cas `app/distribution/disk_space.py` et
  `tests/test_distribution_disk_space.py`. Copie cloud initiale en 3,63 s.
  Patch local de ces deux fichiers (message seulement, ni transfert ni
  stockage). Plan ciblé Doctor READY et check ciblé PASS ; 5 tests en 0,81 s
  écoulée. Reprise propre en 0,21 s avant / 0,23 s après ; reprise sur les deux
  fichiers modifiés en 0,76 s (mesures unitaires de processus).
- **Dérive réelle :** deux commits locaux concurrents ont modifié la même
  fixture Quêtes. Git a signalé un conflit sur le test et sur l'index
  généré ; le handoff a exigé `REPLAN_REQUIRED` (SHA, diff, état propre et
  index exact), avec le test pertinent proposé. Aucun résultat ancien repris.
- **Limites :** ces volumes sont des octets de JSON, pas des tokens ni des
  lectures de fournisseur. Un relais a retrouvé son test en moins de deux
  minutes ; le ratio de temps actif >70 % et la comparaison contrôlée du
  travail complet entre agents ne sont pas démontrés. Aucune certification
  de phase ni recette réelle Windows/DOFUS n'a été exécutée.

**OPTV-013 :** sur le SHA rejoué, `tools/ai_context.py` sérialise la navigation
et la reprise en JSON/Markdown ; `tools/atlas_doctor_lib/agent_protocol.py`
borne le transport et distingue le contexte obligatoire. Ces deux chemins
n'émettent pas de réponse de fournisseur de modèles. Le streaming de réponse
web n'est donc pas applicable à ce routeur CLI Windows/Python ; aucune
optimisation utilisateur ou SQLite n'est revendiquée.

**OPTV-039 :** les tests explicites restent dans la carte propriétaire et les
candidats des modules existants ; les contrôles Linux Python et Qt hors écran
ne remplacent ni les parcours CI hébergés ni la recette réelle regroupée
dans #502/#539. Les charges de travail tests/CI restent sous les mêmes
règles ; aucun changement d'application, de données joueur ou d'installateur.

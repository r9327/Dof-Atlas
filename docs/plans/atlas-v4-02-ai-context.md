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

## Comparaison contrôlée et reprises croisées

Deux agents distincts ont recommencé les deux tâches, sur quatre checkouts
isolés, avec le même Python 3.13, Qt hors écran et les mêmes règles et
propriétaires. A (`f03e26efb66d3951c5981748f36d0d09e163476a`) remet uniquement
l'ancien routage dans le candidat B (`52c38f428bca9cd068befd516dad8688adadba77`)
et régénère l'index. Le témoin local ne retire donc pas les propriétaires
nécessaires pour que Doctor autorise l'expérience ; aucun de ces patches
Quêtes/launcher n'a été publié.

| Cas | Setup A → B | Plan A → B | Du checkout au premier test vert, A → B | JSON route A → B |
| --- | ---: | ---: | ---: | ---: |
| Cache Quêtes | 7,3 → 3,5 s | 84,2 → 67,9 s | 92,7 → 98,8 s | 629 → 673 octets |
| Diagnostic disque | 7,4 → 8,0 s | 64,4 → 67,9 s | 72,7 → 93,1 s | 584 → 660 octets |

Les deux agents ont consulté le banc Quêtes, la vue et le service profil
réels ; le candidat a aussi consulté le catalogue de détail pendant le
diagnostic. Pour le launcher, ils ont consulté le calcul de budget, son
appelant et son test. Dans B, les deux ancres pertinentes remplacent les
ancres UI génériques de Quêtes et l'absence de repères du launcher. Doctor
demande la même lecture obligatoire dans les deux bras : 31 212 caractères
avant édition pour Quêtes, 38 747 pour le launcher. Le JSON et la taille
des règles ne sont pas des tokens ni des lectures réellement facturées.

**Reprises croisées.** Chacun a reçu les deux handoffs de l'autre avec
`handoff --against`. Sur les quatre copies modifiées, la reprise a demandé
une replanification et le bon test, sans réutiliser les anciens résultats.
Le prochain test a été identifié en 0,80–3,96 s sur le cloud déjà attaché,
et le test relancé a terminé en 1,62–4,83 s depuis l'ouverture du reçu.
Chaque bras, puis l'autre agent, a obtenu 16/16 pour Quêtes et 5/5 pour le
launcher. Le cas séparé de conflit Git décrit plus haut reste une preuve
distincte. Aucun test CI n'a tourné sur les quatre patches jetables.

**Conclusion.** Ce petit échantillon confirme les bons repères et la reprise
sous deux minutes. Il ne montre ni accélération du cycle complet ni part
réelle de développement actif >70 % : la préparation du patch A a chevauché
le plan et son chronomètre d'édition ne mesure que l'application du patch.
Les essais ont aussi partagé l'hôte et le bloc de lecture commun par bras.
Le temps écoulé le plus important est celui du plan (64–84 s) ; mesurer ce
coût à froid et à chaud sur des essais séquentiels est plus utile que
surinterpréter un seul cycle par cas et par bras.

## Reprise après livraison du Shell — 18 décembre 2026

Le merge ordinaire de `main@6972d07c` préserve les deux entrées de plan
V4-02 et V4-03 dans `project_docs.yaml` et régénère l'index IA. Aucun code
Shell n'est dupliqué dans le diff de la V4-02. Sur ce socle combiné local
`2acbc91d`, Graphify 0.9.72 est EXACT/PASS et le préflight structurel READY.
Les quatre consommateurs directs de `tool_audit.py` sont identifiés, dont
le catalogue ; aucune modification de leur interface publique.

Le profil du catalogue à froid montre le coût des traversées AST répétées.
Les trois recherches indépendantes (imports, invocations et contrats) lisent
maintenant la même liste de nœuds, dans l'ordre breadth-first initial.
Aucun cache nouveau, aucune règle de sélection ou validation modifiée. Les
quatre processus A/B/A/B sur le même corpus de travail ont duré
11,158 / 10,084 / 10,926 / 10,224 s : médiane 11,042 → 10,154 s (−8,0 %).
Rapports structurés identiques octet pour octet (SHA256
`b50246af81b88691ccaa5f19c0ae1f797765eb270b883ebbf617d8d32d749f6f`).
Le corpus inclut un cas expérimental mixte imports/appels/contrats/fichier
invalide non ajouté au diff ; les suites existantes restent inchangées.
Hôte partagé, petit échantillon : gain du catalogue seulement, pas du cycle
agent complet. L'algorithme ne modifie aucun comportement runtime.

### Rejeu indépendant du Launcher avant cette modification

Sur le SHA **distant** `1ff8d2f85b6e042ceca14125e6e8272ef12a83c9`, un autre
agent a refait le parcours jetable : clone réussi 25 s, plan froid 16,804 s,
plan chaud 0,797 s (mêmes 5 modules recommandés et 38 747 caractères de
règles), route 660 octets/0,080 s. Les trois assertions de frontières du
message Mio à libérer échouent sans correction puis 5/5 tests passent
avec elle ; Doctor ciblé PASS en 26,312 s. Handoff propre→modifié
`REPLAN_REQUIRED`, bon test retrouvé en 0,355 s et relancé en 0,535 s cumulé ;
les résultats anciens ne sont pas repris. Aucun patch fonctionnel publié.
La fenêtre observable avant écriture (19,965 s, latences incluses) représente
au plus 31,9 % de la somme des durées observées jusqu'au premier vert ;
aucune télémétrie du temps actif interne ni mesure Windows complète.
La cible >70 % reste non démontrée, ATV4-023 reste ouvert.

### Détection directe des appels de processus — 18 décembre

L'audit inspecte désormais la forme AST exacte `module.méthode` des appels
à `subprocess`/`os`, au lieu de reconstruire le texte de chaque appel Python.
Les noms de modules/méthodes reconnus, la tolérance de casse, les arguments
littéraux et l'exclusion des appels imbriqués/non qualifiés restent identiques.
Le test ciblé couvre ces frontières. A/B/A/B en quatre processus distincts
sur le même corpus de travail à partir de `b4cee186` :
13,978 / 12,942 / 13,357 / 11,672 s, médiane 13,668 → 12,307 s (−10,0 %).
Rapports identiques octet pour octet (363 511 octets, SHA256
`b50246af81b88691ccaa5f19c0ae1f797765eb270b883ebbf617d8d32d749f6f`).
30 tests audit/catalogue PASS. Mesure locale du coût de l'audit uniquement,
pas de gain actif de bout en bout ni de certification ATV4-023.

### Reprise après V4-04 et préfiltre de l'audit — 18 décembre

Merge local `a5007a199559165f1275ce91689a7598ffd1d1b1` de
`main@3d04a1aa79dd2da2214ddecf0b4cb26d5d977d6c` : seul conflit dans l'index
IA, régénéré puis vérifié. Aucun code lifecycle dans le diff propre à #504.

Le contrôle des appels au répertoire courant n'effectue plus de reconstruction
AST pour les fonctions dont la forme ou le nom exclut déjà un des trois
appels reconnus. Le scan des contrats ignore les appels sans aucune chaîne
littérale. Les critères de référence, avertissements et règles restent
inchangés. Nouveau test de frontière : appels qualifiés, parenthèses,
fonctions de même nom non qualifiées et mentions littérales.

Sur le même corpus de travail Linux/Python 3.13, quatre processus A/B/A/B :
11,491 / 10,843 / 10,368 / 11,856 s. La médiane ne montre pas de gain
chronométrique (hôte partagé, test concurrent), mais le compteur des appels
à `_expression_name` passe de 48 321 à 4 par audit. Les quatre rapports sont
identiques (380 190 octets, SHA256
`f3e56fd3de022f453b6a3079cb63d7d9a07c03bca7a2370c3ead1d46e54939a1`).
31 tests audit/catalogue et 10 sous-tests PASS sur l'arbre de développement.
Le rejeu du socle avant modification a passé 64 tests et 76 sous-tests.
Ne pas extrapoler à la durée active de l'agent : ATV4-023 reste ouvert.

### Parcours AST des métadonnées d'outils — 19 décembre

Sur `391d93677c2ef1260ddf4288460e780aaad1b20b`, le profil du plan froid
Doctor du launcher sous cProfile (28,36 s, instrumentation incluse)
attribue 26,81 s au catalogue, dont 24,17 s à l'audit. Graphify 0.9.72
EXACT/PASS, quatre consommateurs directs confirmés (catalogue et trois
modules de tests) et plan structurel READY avant édition.

Après la mutualisation déjà faite des références de corpus, les métadonnées
de chaque outil réutilisent désormais un seul parcours AST du code source
pour les trois prédicats indépendants (forme, répertoire courant, sys.path).
Le parse et les prédicats restent identiques ; aucun cache ni règle nouvelle.
Le test de frontière couvre un même outil avec les trois prédicats et un
fichier invalide, dont les mentions ne sont pas assimilées à du code exécuté.

Catalogue complet à froid en quatre processus distincts A/B/A/B (même
corpus de travail, Linux/Python 3.13) : 11,212 / 10,448 / 10,876 /
10,661 s ; médiane 11,044 → 10,555 s (−4,4 %). Les 656 parcours de racine
AST supprimés ramènent le nombre total de parcours de modules du catalogue
de 2 779 à 2 123. Les quatre rapports sont identiques (410 387 octets,
SHA256 `4441c1f6cad9e60a54db59b9f03ce178008cf66ab5f3d670c1c97bdf0907a03b`).
42 tests et 14 sous-tests audit/catalogue, contrats de preuve et consommateurs
Guide PASS sur cet arbre. Hôte partagé, échantillon court : observation du
coût froid du catalogue uniquement, pas du cycle de développement complet.

Pour ATV4-023, le manque restant est une mesure du temps actif réel, pas une
nouvelle couche de routage. Rejouer les deux cas figés sur une session par
agent et des fenêtres séquentielles, noter avec les horodatages existants
les entrées/sorties de setup, lecture/édition, commandes et tests, et séparer
l'attente d'outil, le travail parallèle et les temps non attribuables. La
durée observable d'une phase lecture/édition n'est qu'un proxy si la
télémétrie active de l'agent n'est pas disponible ; ne pas annoncer >70 %
à partir de ce proxy ni allonger artificiellement les tâches. La cible reste
non démontrée ; aucun changement de certification ou de règles de lecture.
